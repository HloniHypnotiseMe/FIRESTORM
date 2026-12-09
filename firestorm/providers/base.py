"""Provider interface."""
from abc import ABC, abstractmethod

from firestorm.models import ScrapeResult


class Provider(ABC):
    name: str

    @abstractmethod
    async def scrape(self, url: str) -> ScrapeResult:
        raise NotImplementedError
