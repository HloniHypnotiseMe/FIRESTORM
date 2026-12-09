"""Normalize and preserve collection provenance."""
class ExtractionAgent:
    @staticmethod
    def run(result):
        payload = result.model_dump(mode="json")
        payload["evidence"] = {
            "source_url": result.final_url,
            "provider": result.provider,
            "fetched_at": payload["fetched_at"],
        }
        return payload
