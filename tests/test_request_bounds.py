import pytest

from agents.policy_agent import validate_target


def test_target_rejects_url_longer_than_configured_limit():
    with pytest.raises(ValueError, match="exceeds configured limit"):
        validate_target("https://example.com/" + "a" * 50, max_url_length=30)


def test_target_rejects_non_string_url():
    with pytest.raises(ValueError, match="non-empty string"):
        validate_target(None)
