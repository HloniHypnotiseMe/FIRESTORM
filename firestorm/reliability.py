"""Bounded retry primitives for transient provider failures."""
from dataclasses import dataclass


class RetryableProviderError(RuntimeError):
    """A provider failure explicitly classified as safe to retry."""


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
