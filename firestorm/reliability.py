"""Bounded retries and provider circuit breakers."""
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass


class RetryableProviderError(RuntimeError):
    """A provider failure explicitly classified as safe to retry."""


class CircuitOpenError(RuntimeError):
    """A provider circuit is open and requests are temporarily blocked."""


@dataclass(frozen=True)
class RetryPolicy:
    max_retries: int = 2
    backoff_seconds: float = 0.5
    max_backoff_seconds: float = 8.0

    def __post_init__(self):
        if self.max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        if self.backoff_seconds <= 0:
            raise ValueError("backoff_seconds must be greater than zero")
        if self.max_backoff_seconds <= 0:
            raise ValueError("max_backoff_seconds must be greater than zero")

    def delay(self, retry_index: int) -> float:
        if retry_index < 0:
            raise ValueError("retry_index cannot be negative")
        return min(
            self.backoff_seconds * (2 ** retry_index),
            self.max_backoff_seconds,
        )


@dataclass
class _CircuitState:
    failures: int = 0
    opened_at: float | None = None
    probe_in_flight: bool = False


class ProviderCircuitBreaker:
    """Per-provider circuit breaker with one controlled half-open probe."""

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least one")
        if recovery_timeout_seconds <= 0:
            raise ValueError("recovery_timeout_seconds must be greater than zero")
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self._clock = clock
        self._states: dict[str, _CircuitState] = {}
        self._lock = threading.Lock()

    def allow_request(self, provider: str) -> None:
        """Allow a closed circuit or reserve the single half-open probe."""
        with self._lock:
            state = self._states.setdefault(provider, _CircuitState())
            if state.opened_at is None:
                return
            if self._clock() - state.opened_at < self.recovery_timeout_seconds:
                raise CircuitOpenError(f"Provider '{provider}' circuit is open")
            if state.probe_in_flight:
                raise CircuitOpenError(
                    f"Provider '{provider}' circuit is half-open; probe already in flight"
                )
            state.probe_in_flight = True

    def record_success(self, provider: str) -> None:
        """Close the circuit and reset its consecutive failure count."""
        with self._lock:
            state = self._states.setdefault(provider, _CircuitState())
            state.failures = 0
            state.opened_at = None
            state.probe_in_flight = False

    def record_failure(self, provider: str) -> None:
        """Record one exhausted transient request and open/reopen if necessary."""
        with self._lock:
            state = self._states.setdefault(provider, _CircuitState())
            state.failures += 1
            state.probe_in_flight = False
            if state.opened_at is not None or state.failures >= self.failure_threshold:
                state.opened_at = self._clock()

    def release_probe(self, provider: str) -> None:
        """Release a half-open reservation when a caller is cancelled."""
        with self._lock:
            state = self._states.get(provider)
            if state is not None:
                state.probe_in_flight = False

    def status(self, provider: str) -> str:
        """Return closed, open, or half_open for diagnostics."""
        with self._lock:
            state = self._states.get(provider)
            if state is None or state.opened_at is None:
                return "closed"
            if self._clock() - state.opened_at < self.recovery_timeout_seconds:
                return "open"
            return "half_open"
