from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import fal_client
import httpx
import pytest

from openanimate import providers
from openanimate.providers import base as provider_base
from openanimate.providers.base import ProviderError, with_retry
from openanimate.providers.fal import FalProvider

ENDPOINT = "fal-ai/nano-banana-pro"


class FakeClient:
    def __init__(self) -> None:
        self.statuses: list = []
        self.results: list = []
        self.submitted: list[tuple[str, dict]] = []
        self.cancelled: list[tuple[str, str]] = []
        self.uploaded: list[Path] = []
        self.status_calls = 0

    async def submit(self, endpoint: str, arguments: dict):
        self.submitted.append((endpoint, arguments))
        return SimpleNamespace(request_id="req-123")

    async def status(self, endpoint: str, request_id: str, *, with_logs: bool = False):
        self.status_calls += 1
        item = self.statuses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def result(self, endpoint: str, request_id: str):
        item = self.results.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def cancel(self, endpoint: str, request_id: str) -> None:
        self.cancelled.append((endpoint, request_id))

    async def upload_file(self, path: Path) -> str:
        self.uploaded.append(Path(path))
        return "https://fal.media/uploaded.png"


async def test_fal_provider_submit_status_result_cancel_upload(tmp_path: Path) -> None:
    client = FakeClient()
    provider = FalProvider(client=client)

    request_id = await provider.submit(ENDPOINT, {"prompt": "a fox"})
    assert request_id == "req-123"
    assert client.submitted == [(ENDPOINT, {"prompt": "a fox"})]

    client.statuses = [
        fal_client.Queued(position=2),
        fal_client.InProgress(logs=None),
        fal_client.Completed(logs=None, metrics={}),
        fal_client.Completed(logs=None, metrics={}, error="boom"),
    ]
    assert await provider.status(ENDPOINT, request_id) == "submitted"
    assert await provider.status(ENDPOINT, request_id) == "in_progress"
    assert await provider.status(ENDPOINT, request_id) == "completed"
    assert await provider.status(ENDPOINT, request_id) == "failed"

    client.results = [{"images": [{"url": "https://fal.media/out.png"}]}]
    result = await provider.result(ENDPOINT, request_id)
    assert result["images"][0]["url"].endswith("out.png")

    await provider.cancel(ENDPOINT, request_id)
    assert client.cancelled == [(ENDPOINT, request_id)]

    image = tmp_path / "frame.png"
    image.write_bytes(b"png-bytes")
    url = await provider.upload(image)
    assert url == "https://fal.media/uploaded.png"
    assert client.uploaded == [image]


async def test_fal_provider_retries_transient_status_errors(monkeypatch) -> None:
    monkeypatch.setattr(provider_base, "RETRY_BASE_DELAY", 0.0)
    client = FakeClient()
    provider = FalProvider(client=client)
    client.statuses = [
        httpx.ConnectError("connection reset"),
        httpx.ReadTimeout("timeout"),
        fal_client.Completed(logs=None, metrics={}),
    ]
    status = await with_retry(lambda: provider.status(ENDPOINT, "req-123"))
    assert status == "completed"
    assert client.status_calls == 3


async def test_fal_provider_maps_http_errors_to_provider_errors(monkeypatch) -> None:
    monkeypatch.setattr(provider_base, "RETRY_BASE_DELAY", 0.0)
    client = FakeClient()
    provider = FalProvider(client=client)
    request = httpx.Request("GET", "https://queue.fal.run/result")
    client.results = [
        fal_client.FalClientHTTPError(
            message="Unprocessable entity",
            status_code=422,
            response_headers={},
            response=httpx.Response(422, request=request),
        )
    ]
    with pytest.raises(ProviderError, match="Unprocessable entity"):
        await provider.result(ENDPOINT, "req-123")

    client.results = [
        fal_client.FalClientHTTPError(
            message="Invalid key",
            status_code=401,
            response_headers={},
            response=httpx.Response(401, request=request),
        )
    ]
    with pytest.raises(ProviderError, match="Check that FAL_KEY"):
        await provider.result(ENDPOINT, "req-123")


async def test_provider_factory_requires_fal_key(monkeypatch) -> None:
    monkeypatch.setenv("OPENANIMATE_PROVIDER", "fal")
    monkeypatch.delenv("FAL_KEY", raising=False)
    providers.reset_provider()
    with pytest.raises(ProviderError, match="FAL_KEY is not set"):
        providers.get_provider()


def test_fal_provider_uses_environment_key(monkeypatch) -> None:
    monkeypatch.setenv("FAL_KEY", "test-key")
    provider = FalProvider()
    client = provider._get_client()
    assert isinstance(client, fal_client.AsyncClient)
    assert client.key == "test-key"
