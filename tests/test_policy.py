import pytest

from agents.policy_agent import validate_target


def test_rejects_file_scheme():
    with pytest.raises(ValueError):
        validate_target("file:///etc/passwd")


def test_rejects_embedded_credentials():
    with pytest.raises(ValueError):
        validate_target("https://user:pass@example.com")


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/admin",
    "http://10.0.0.5/",
    "http://192.168.1.2/",
    "http://[::1]/",
    "http://service.internal/",
    "http://host.local/",
])
def test_rejects_private_and_internal_targets(url):
    with pytest.raises(ValueError):
        validate_target(url)


def test_accepts_public_https_hostname():
    validate_target("https://example.com/path")
