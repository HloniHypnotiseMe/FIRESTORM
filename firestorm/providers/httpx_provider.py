"""Conservative HTTPX provider for ordinary public pages."""
import ipaddress
import socket
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from firestorm.models import ScrapeResult
from firestorm.providers.base import Provider


def validate_public_http_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only absolute HTTP(S) URLs are supported")
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith((".localhost", ".local")):
        raise ValueError("Local network destinations are not allowed")
    try:
        addresses = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise ValueError(f"Host could not be resolved: {host}") from exc
    for item in addresses:
        ip = ipaddress.ip_address(item[4][0].split("%")[0])
        if not ip.is_global:
            raise ValueError("Non-public IP destinations are not allowed")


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
        validate_public_http_url(url)
        headers = {"User-Agent": self.user_agent, "Accept": "text/html,application/xhtml+xml"}
        async with httpx.AsyncClient(
            timeout=self.timeout, follow_redirects=False, headers=headers
        ) as client:
            response = await client.get(url)
            if response.is_redirect:
                raise ValueError(
                    "Redirects are not followed automatically; validate the destination separately"
                )
            if len(response.content) > self.max_bytes:
                raise ValueError("Response exceeds configured byte limit")
            response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        if "html" not in content_type.lower():
            text = response.text[:self.max_bytes]
            title = None
        else:
            soup = BeautifulSoup(response.text, "html.parser")
            title = soup.title.get_text(" ", strip=True) if soup.title else None
            for node in soup(["script", "style", "noscript", "svg"]):
                node.decompose()
            text = soup.get_text(" ", strip=True)
        return ScrapeResult(
            requested_url=url, final_url=str(response.url), provider=self.name,
            status_code=response.status_code, title=title, text=text,
            metadata={"content_type": content_type},
        )
