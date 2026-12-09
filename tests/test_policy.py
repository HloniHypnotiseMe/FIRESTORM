import pytest
from agents.policy_agent import validate_target


def test_rejects_file_scheme():
    with pytest.raises(ValueError):
        validate_target("file:///etc/passwd")


def test_rejects_embedded_credentials():
    with pytest.raises(ValueError):
        validate_target("https://user:pass@example.com")
