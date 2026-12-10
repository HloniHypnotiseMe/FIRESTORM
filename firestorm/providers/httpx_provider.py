"""HTTPX provider with connection-level public-IP pinning."""
import ipaddress
import socket
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from firestorm.models import ScrapeResult
from firestorm.providers.base import Provider


def resolve_public_addresses(url: str) -> tuple[str, str, int, list[str]]:
    """Resolve once, reject mixed/private answers, and return validated IPs."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only absolute HTTP(S) URLs are supported")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Embedded URL credentials are not allowed")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as exc:
        raise ValueError("URL contains an invalid port") from exc

    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".test")):
        raise ValueError("Local network destinations are not allowed")
    try:
        answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Host could not be resolved: {host}") from exc
    if not answers:
        raise ValueError(f"Host returned no addresses: {host}")

    addresses = []
    for answer in answers:
        try:
            address = ipaddress.ip_address(answer[4][0].split("%")[0])
        except ValueError as exc:
            raise ValueError("DNS returned an invalid IP address") from exc
        if not address.is_global:
            raise ValueError("Non-public IP destinations are not allowed")
        value = str(address)
        if value not in addresses:
            addresses.append(value)
    return parsed.scheme, host, port, addresses


def validate_public_http_url(url: str) -> None:
    """Compatibility wrapper used by callers that only need preflight validation."""
    resolve_public_addresses(url)


def build_pinned_request(
    client: httpx.AsyncClient, url: str, address: str
) -> httpx.Request:
    """Build a request to the pinned IP while retaining HTTP Host and TLS SNI."""
    parsed = urlparse(url)
    scheme, host, port, _ = resolve_public_addresses(url)
    original = httpx.URL(url)
    pinned_url = original.copy_with(host=address.encode("ascii"))
    default_port = 443 if scheme == "https" else 80
    authority_host = f"[{host}]" if ":" in host else host
    authority = authority_host if port == default_port else f"{authority_host}:{port}"
    headers = {
        "Host": authority,
        "User-Agent": "FIRESTORM/0.1",
        "Accept": "text/html,application/xhtml+xml",
    }
    extensions = {}
    try:
        ipaddress.ip_address(host)
    except ValueError:
        extensions["sni_hostname"] = host.encode("idna")
    return client.build_request(
        "GET", pinned_url, headers=headers, extensions=extensions
    )


class HttpxProvider(Provider):
    name = "httpx"

    def __init__(
        self, timeout: float = 20, max_bytes: int = 2_000_000,
        user_agent: str = "FIRESTORM/0.1"
    ):
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.user_agent = user_agent

    async def scrape(self, url: str) -> ScrapeResult:
        scheme, host, port, addresses = resolve_public_addresses(url)
        default_port = 443 if scheme == "https" else 80
        authority_host = f"[{host}]" if ":" in host else host
        authority = authority_host if port == default_port else f"{authority_host}:{port}"
        headers = {
            "Host": authority,
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml",
        }
        extensions = {}
        try:
            ipaddress.ip_address(host)
        except ValueError:
            extensions["sni_hostname"] = host.encode("idna")

        # Disable environment proxies: a proxy would resolve/connect independently,
        # defeating the direct pinned-IP guarantee.
        async with httpx.AsyncClient(
            timeout=self.timeout,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            request = client.build_request(
                "GET",
                httpx.URL(url).copy_with(host=addresses[0].encode("ascii")),
                headers=headers,
                extensions=extensions,
            )
            async with client.stream(request.method, request.url, headers=request.headers,
                                     extensions=request.extensions) as response:
                if response.is_redirect:
                    raise ValueError(
                        "Redirects are not followed automatically; validate the destination separately"
                    )
                response.raise_for_status()
                content_length = response.headers.get("content-length")
                if content_length and content_length.isdigit() and int(content_length) > self.max_bytes:
                    raise ValueError("Response exceeds configured byte limit")
                chunks = bytearray()
                async for chunk in response.aiter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > self.max_bytes:
                        raise ValueError("Response exceeds configured byte limit")
                body = bytes(chunks)
                content_type = response.headers.get("content-type", "")
                response_status = response.status_code
                response_encoding = response.encoding or "utf-8"

        decoded = body.decode(response_encoding, errors="replace")
        if "html" not in content_type.lower():
            text = decoded
            title = None
        else:
            soup = BeautifulSoup(decoded, "html.parser")
            title = soup.title.get_text(" ", strip=True) if soup.title else None
            for node in soup(["script", "style", "noscript", "svg"]):
                node.decompose()
            text = soup.get_text(" ", strip=True)
        return ScrapeResult(
            requested_url=url, final_url=url, provider=self.name,
            status_code=response_status, title=title, text=text,
            metadata={"content_type": content_type, "pinned_ip": addresses[0]},
        )
