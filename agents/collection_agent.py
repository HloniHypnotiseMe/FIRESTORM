"""Bounded one-target collection role."""
class CollectionAgent:
    def __init__(self, orchestrator):
        self.orchestrator = orchestrator

    async def run(self, url: str, provider: str | None = None):
        from agents.policy_agent import validate_target
        validate_target(url)
        return await self.orchestrator.scrape(url, provider)
