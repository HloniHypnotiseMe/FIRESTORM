import socket

import httpx
import pytest

from firestorm.providers.httpx_provider import (
    HttpxProvider,
    build_pinned_request,
    resolve_public_addresses,
)
from firestorm.reliability import RetryableProviderError


class _AsyncBody(httpx.AsyncByteStream):
    def __init__(self, body=b""):
        self.body = body

    async def __aiter__(self):
        if self.body:
            yield self.body

    async def aclose(self):
        return None


def _public_dns(*args, **kwargs):
    return [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
    ]


def test_resolves_public_address_once(monkeypatch):
    calls = []

    def resolve(*args, **kwargs):
        calls.append((args, kwargs))
        return _public_dns()

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    scheme, host, port, addresses = resolve_public_addresses("https://example.com/path")
    assert (scheme, host, port) == ("https", "example.com", 443)
    assert addresses == ["93.184.216.34"]
    assert len(calls) == 1


def test_rejects_mixed_public_and_private_dns_answers(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: _public_dns() + [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.4", 443))
        ],
    )
    with pytest.raises(ValueError, match="Non-public"):
        resolve_public_addresses("https://example.com")


def test_rejects_empty_dns_answers(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [])
    with pytest.raises(ValueError, match="no addresses"):
        resolve_public_addresses("https://example.com")


@pytest.mark.asyncio
async def test_pinned_request_uses_ip_but_preserves_host_and_tls_sni():
    async with httpx.AsyncClient(trust_env=False) as client:
        request = build_pinned_request(
            client, "https://example.com:8443/path?q=1",
            "93.184.216.34", "FIRESTORM-test",
        )
    assert request.url.host == "93.184.216.34"
    assert request.url.port == 8443
    assert request.headers["host"] == "example.com:8443"
    assert request.headers["user-agent"] == "FIRESTORM-test"
    assert request.extensions["sni_hostname"] == b"example.com"


@pytest.mark.asyncio
async def test_pinned_ip_literal_does_not_override_sni():
    async with httpx.AsyncClient(trust_env=False) as client:
        request = build_pinned_request(
            client, "https://8.8.8.8/", "8.8.8.8", "FIRESTORM-test"
        )
    assert request.url.host == "8.8.8.8"
    assert "sni_hostname" not in request.extensions


class _ResponseTransport(httpx.AsyncBaseTransport):
    def __init__(self, status_code, headers=None, body=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self.body = body
        self.requests = []

    async def handle_async_request(self, request):
        self.requests.append(request)
        return httpx.Response(
            self.status_code,
            headers=self.headers,
            stream=_AsyncBody(self.body),
            request=request,
        )

    async def aclose(self):
        return None


def _install_transport(monkeypatch, transport):
    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "firestorm.providers.httpx_provider.httpx.AsyncClient",
        lambda **kwargs: real_async_client(transport=transport, **kwargs),
    )
    monkeypatch.setattr(
        "firestorm.providers.httpx_provider.socket.getaddrinfo", _public_dns
    )


@pytest.mark.asyncio
async def test_httpx_rejects_redirect_without_following_destination(monkeypatch):
    transport = _ResponseTransport(302, {"location": "http://127.0.0.1/admin"})
    _install_transport(monkeypatch, transport)
    provider = HttpxProvider()

    with pytest.raises(ValueError, match="Redirects are not followed"):
        await provider.scrape("https://example.com/private")

    assert len(transport.requests) == 1


@pytest.mark.asyncio
async def test_httpx_rejects_oversized_response_from_content_length(monkeypatch):
    transport = _ResponseTransport(200, {"content-length": "32"}, b"x" * 32)
    _install_transport(monkeypatch, transport)
    provider = HttpxProvider(max_bytes=16)

    with pytest.raises(ValueError, match="byte limit"):
        await provider.scrape("https://example.com/large")

    assert len(transport.requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [408, 425, 429, 500, 502, 503, 504])
async def test_httpx_classifies_transient_http_status_for_retry(monkeypatch, status_code):
    transport = _ResponseTransport(status_code)
    _install_transport(monkeypatch, transport)
    provider = HttpxProvider()

    with pytest.raises(RetryableProviderError, match=f"status {status_code}"):
        await provider.scrape("https://example.com/transient")

    assert len(transport.requests) == 1


@pytest.mark.asyncio
async def test_httpx_does_not_classify_not_found_as_retryable(monkeypatch):
    transport = _ResponseTransport(404)
    _install_transport(monkeypatch, transport)
    provider = HttpxProvider()

    with pytest.raises(RuntimeError, match="httpx request failed"):
        await provider.scrape("https://example.com/missing")

    assert len(transport.requests) == 1
