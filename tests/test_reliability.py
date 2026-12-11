import pytest

from firestorm.reliability import CircuitOpenError, ProviderCircuitBreaker


def test_circuit_breaker_allows_only_one_half_open_probe():
    now = [0.0]
    breaker = ProviderCircuitBreaker(
        failure_threshold=2,
        recovery_timeout_seconds=5,
        clock=lambda: now[0],
    )

    breaker.allow_request("httpx")
    breaker.record_failure("httpx")
    breaker.allow_request("httpx")
    breaker.record_failure("httpx")
    assert breaker.status("httpx") == "open"

    now[0] = 5.0
    breaker.allow_request("httpx")
    assert breaker.status("httpx") == "half_open"
    with pytest.raises(CircuitOpenError, match="probe already in flight"):
        breaker.allow_request("httpx")

    breaker.record_success("httpx")
    assert breaker.status("httpx") == "closed"


def test_failed_half_open_probe_reopens_circuit():
    now = [0.0]
    breaker = ProviderCircuitBreaker(
        failure_threshold=1,
        recovery_timeout_seconds=3,
        clock=lambda: now[0],
    )

    breaker.allow_request("apify")
    breaker.record_failure("apify")
    now[0] = 3.0
    breaker.allow_request("apify")
    breaker.record_failure("apify")

    assert breaker.status("apify") == "open"


def test_circuit_breaker_rejects_invalid_configuration():
    with pytest.raises(ValueError, match="failure_threshold"):
        ProviderCircuitBreaker(failure_threshold=0)
    with pytest.raises(ValueError, match="recovery_timeout_seconds"):
        ProviderCircuitBreaker(recovery_timeout_seconds=0)
