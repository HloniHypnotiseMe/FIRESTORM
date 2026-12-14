"""Compare repeatable synthetic worker benchmarks across worker counts.

Example:
    python scripts/worker_benchmark_matrix.py --jobs 1000 --workers 1,2,4,8 --repeats 3
"""
from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK = ROOT / "scripts" / "worker_load_test.py"


def parse_worker_counts(value: str) -> list[int]:
    try:
        workers = [int(item.strip()) for item in value.split(",")]
    except ValueError as exc:
        raise argparse.ArgumentTypeError("workers must be comma-separated integers") from exc
    if not workers or any(worker < 1 for worker in workers):
        raise argparse.ArgumentTypeError("every worker count must be at least 1")
    if len(set(workers)) != len(workers):
        raise argparse.ArgumentTypeError("worker counts must not contain duplicates")
    return workers


def run_once(jobs: int, workers: int, delay_ms: float) -> dict[str, Any]:
    command = [
        sys.executable,
        str(BENCHMARK),
        "--jobs",
        str(jobs),
        "--workers",
        str(workers),
        "--delay-ms",
        str(delay_ms),
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        details = (exc.stderr or exc.stdout or "").strip()
        raise RuntimeError(
            f"Worker benchmark failed for {workers} workers "
            f"(exit code {exc.returncode}).\n{details}"
        ) from exc
    report = json.loads(completed.stdout)
    if (
        report["jobs_submitted"] != jobs
        or report["jobs_succeeded"] != jobs
        or report["jobs_failed_or_other"] != 0
        or report["duplicate_executions"] != 0
        or report["provider_executions"] != jobs
        or report["unique_provider_executions"] != jobs
        or report["total_claim_attempts"] != jobs
    ):
        raise RuntimeError(
            f"Benchmark acceptance failed for {workers} workers: "
            f"{json.dumps(report, sort_keys=True)}"
        )
    return report


def run_matrix(
    jobs: int, worker_counts: list[int], repeats: int, delay_ms: float
) -> dict[str, Any]:
    # Interleave worker counts so one configuration does not always run
    # earlier or later than the others under changing machine load.
    runs_by_workers = {workers: [] for workers in worker_counts}
    for _ in range(repeats):
        for workers in worker_counts:
            runs_by_workers[workers].append(run_once(jobs, workers, delay_ms))

    comparisons = []
    for workers in worker_counts:
        runs = runs_by_workers[workers]
        elapsed = [float(run["elapsed_seconds"]) for run in runs]
        throughput = [float(run["jobs_per_second"]) for run in runs]
        comparisons.append(
            {
                "workers": workers,
                "repeats": repeats,
                "median_elapsed_seconds": round(statistics.median(elapsed), 3),
                "min_elapsed_seconds": round(min(elapsed), 3),
                "max_elapsed_seconds": round(max(elapsed), 3),
                "median_jobs_per_second": round(statistics.median(throughput), 2),
                "runs": runs,
            }
        )
    return {
        "jobs_per_run": jobs,
        "synthetic_delay_ms": delay_ms,
        "comparisons": comparisons,
        "notes": [
            "Each run uses a fresh temporary SQLite database.",
            "Elapsed time covers worker execution, not Python process startup.",
            "This synthetic benchmark makes no network requests and is not a production capacity guarantee.",
            "Compare medians; investigate large variation between minimum and maximum runs.",
        ],
    }


def format_summary(report: dict[str, Any]) -> str:
    """Return a short operator-friendly PASS/FAIL report."""
    comparisons = report["comparisons"]
    total_runs = sum(item["repeats"] for item in comparisons)
    best = max(comparisons, key=lambda item: item["median_jobs_per_second"])
    lines = [
        "FIRESTORM WORKER CHECK",
        (
            f"Workload: {report['jobs_per_run']} jobs per run | "
            f"{report['synthetic_delay_ms']:g} ms simulated wait | "
            f"{total_runs} total runs"
        ),
    ]

    for item in comparisons:
        workers = item["workers"]
        runs = item["runs"]
        passed = all(
            run["jobs_submitted"] == report["jobs_per_run"]
            and run["jobs_succeeded"] == report["jobs_per_run"]
            and run["jobs_failed_or_other"] == 0
            and run["duplicate_executions"] == 0
            and run["provider_executions"] == report["jobs_per_run"]
            and run["unique_provider_executions"] == report["jobs_per_run"]
            and run["total_claim_attempts"] == report["jobs_per_run"]
            for run in runs
        )
        status = "PASS" if passed else "FAIL"
        lines.append(
            f"{workers} worker(s): {status} | "
            f"{item['median_jobs_per_second']:.2f} jobs/sec median | "
            f"{item['median_elapsed_seconds']:.2f}s median"
        )

    lines.extend(
        [
            (
                f"RELIABILITY: PASS | {total_runs}/{total_runs} runs completed; "
                "no failed jobs or duplicate executions."
            ),
            (
                f"PERFORMANCE: INFO | best observed median: "
                f"{best['workers']} worker(s) at "
                f"{best['median_jobs_per_second']:.2f} jobs/sec."
            ),
            "Note: simulated workload only; this is not a real-world capacity guarantee.",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=1000)
    parser.add_argument("--workers", type=parse_worker_counts, default=[1, 2, 4, 8])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--delay-ms", type=float, default=1.0)
    parser.add_argument(
        "--summary",
        action="store_true",
        help="print a short PASS/FAIL report instead of the full JSON results",
    )
    args = parser.parse_args()

    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if args.repeats < 1:
        parser.error("--repeats must be at least 1")
    if args.delay_ms < 0:
        parser.error("--delay-ms cannot be negative")

    report = run_matrix(args.jobs, args.workers, args.repeats, args.delay_ms)
    if args.summary:
        print(format_summary(report))
    else:
        print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
