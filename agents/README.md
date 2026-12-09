# FIRESTORM Agents

The first release uses deterministic, bounded agent roles:

- `orchestrator.py`: routes a request to an enabled provider.
- `policy_agent.py`: validates target scope and rejects unsupported URL schemes.
- `collection_agent.py`: invokes exactly one selected provider.
- `extraction_agent.py`: normalizes provider data into the shared result model.
- `discovery_agent.py`: records candidate providers and source metadata; it does not autonomously crawl.

Agent roles are deliberately code-first and auditable. Scraped content is untrusted data, never executable instructions.
