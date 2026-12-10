import socket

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
    "http://host.test/",
])
def test_rejects_private_and_reserved_targets(url):
    with pytest.raises(ValueError):
        validate_target(url)


def test_rejects_invalid_port():
    with pytest.raises(ValueError, match="invalid port"):
        validate_target("https://example.com:invalid/")


def test_rejects_hostname_resolving_to_private_address(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.8", 443))
        ],
    )
    with pytest.raises(ValueError, match="non-public"):
        validate_target("https://example.com")


def test_rejects_mixed_public_and_private_dns_answers(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.10", 443)),
        ],
    )
    with pytest.raises(ValueError, match="non-public"):
        validate_target("https://example.com")


def test_rejects_unresolvable_hostname(monkeypatch):
    def fail_resolution(*args, **kwargs):
        raise socket.gaierror("name resolution failed")

    monkeypatch.setattr(socket, "getaddrinfo", fail_resolution)
    with pytest.raises(ValueError, match="could not be resolved"):
        validate_target("https://does-not-resolve.example")


def test_accepts_public_https_hostname(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        ],
    )
    validate_target("https://example.com/path")


def test_accepts_public_ip_literal():
    validate_target("https://8.8.8.8/")


@pytest.mark.parametrize(
    "url",
    [
        "http://0.0.0.0/",
        "http://169.254.169.254/latest/meta-data/",
        "http://224.0.0.1/",
        "http://[fe80::1]/",
        "http://metadata.google.internal/",
        "http://host.invalid/",
    ],
)
def test_rejects_additional_special_use_targets(url):
    with pytest.raises(ValueError):
        validate_target(url)


def test_rejects_dns_response_containing_invalid_address(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("not-an-ip", 443))
        ],
    )
    with pytest.raises(ValueError, match="invalid IP"):
        validate_target("https://example.com")


def test_rejects_dns_failure_without_leaking_resolution_details(monkeypatch):
    def fail_resolution(*args, **kwargs):
        raise socket.gaierror("temporary resolver failure")

    monkeypatch.setattr(socket, "getaddrinfo", fail_resolution)
    with pytest.raises(ValueError, match="could not be resolved") as error:
        validate_target("https://example.com")
    assert "temporary resolver failure" not in str(error.value)


def test_url_length_limit_is_checked_before_dns(monkeypatch):
    def unexpected_dns(*args, **kwargs):
        pytest.fail("DNS must not run for an overlong URL")

    monkeypatch.setattr(socket, "getaddrinfo", unexpected_dns)
    with pytest.raises(ValueError, match="exceeds configured limit"):
        validate_target("https://example.com/" + "x" * 100, max_url_length=30)
