from types import ModuleType, SimpleNamespace

import pytest

from firestorm.providers.apify_provider import ApifyProvider


class RunModel:
    def model_dump(self, by_alias=False):
        key = "defaultDatasetId" if by_alias else "default_dataset_id"
        return {key: "dataset-123", "status": "SUCCEEDED"}


class FakeDataset:
    text = "Example page content"

    def list_items(self, limit):
        assert limit == 1
        return SimpleNamespace(items=[{
            "url": "https://example.com/",
            "title": "Example Domain",
            "text": self.text,
            "statusCode": 200,
        }])


class FakeClient:
    run_response = None

    def __init__(self, token, max_retries=0, timeout_secs=None):
        assert token == "test-token"
        assert max_retries == 0
        assert timeout_secs == 20

    def actor(self, actor_id):
        assert actor_id == "apify/website-content-crawler"
        return self

    def call(self, run_input, timeout_secs=None):
        assert run_input["maxCrawlPages"] == 1
        assert timeout_secs == 20
        return self.run_response

    def dataset(self, dataset_id):
        assert dataset_id == "dataset-123"
        return FakeDataset()


@pytest.mark.asyncio
@pytest.mark.parametrize("run_response", [
    {"defaultDatasetId": "dataset-123", "status": "SUCCEEDED"},
    RunModel(),
])
async def test_apify_accepts_dict_and_pydantic_run(monkeypatch, run_response):
    FakeClient.run_response = run_response
    fake_module = ModuleType("apify_client")
    fake_module.ApifyClient = FakeClient
    monkeypatch.setitem(__import__("sys").modules, "apify_client", fake_module)

    import asyncio

    async def fake_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    result = await ApifyProvider("test-token").scrape("https://example.com")

    assert result.provider == "apify"
    assert result.status_code == 200
    assert result.title == "Example Domain"
    assert result.text == "Example page content"


@pytest.mark.asyncio
async def test_apify_reports_missing_dataset_id(monkeypatch):
    FakeClient.run_response = {"status": "SUCCEEDED"}
    fake_module = ModuleType("apify_client")
    fake_module.ApifyClient = FakeClient
    monkeypatch.setitem(__import__("sys").modules, "apify_client", fake_module)

    import asyncio

    async def fake_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    with pytest.raises(RuntimeError, match="without a default dataset ID"):
        await ApifyProvider("test-token").scrape("https://example.com")



@pytest.mark.asyncio
async def test_apify_rejects_oversized_dataset_item(monkeypatch):
    FakeClient.run_response = {"defaultDatasetId": "dataset-123", "status": "SUCCEEDED"}
    FakeDataset.text = "x" * 11
    fake_module = ModuleType("apify_client")
    fake_module.ApifyClient = FakeClient
    monkeypatch.setitem(__import__("sys").modules, "apify_client", fake_module)

    import asyncio

    async def fake_to_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", fake_to_thread)

    with pytest.raises(ValueError, match="byte limit"):
        await ApifyProvider("test-token", max_bytes=10).scrape("https://example.com")
    FakeDataset.text = "Example page content"
