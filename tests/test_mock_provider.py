from __future__ import annotations

import pytest

from openanimate.providers.base import ProviderError
from openanimate.providers.mock import MockProvider


async def test_mock_provider_lifecycle() -> None:
    provider = MockProvider()
    request_id = await provider.submit("fal-ai/nano-banana-pro/edit", {"prompt": "a fox"})
    assert request_id.startswith("mock-")
    assert await provider.status("fal-ai/nano-banana-pro/edit", request_id) == "completed"

    result = await provider.result("fal-ai/nano-banana-pro/edit", request_id)
    assert result["request_id"] == request_id
    assert result["arguments"] == {"prompt": "a fox"}

    with pytest.raises(ProviderError, match="cannot be cancelled"):
        await provider.cancel("fal-ai/nano-banana-pro/edit", request_id)


async def test_mock_provider_unknown_request() -> None:
    provider = MockProvider()
    with pytest.raises(ProviderError, match="Submit a new request"):
        await provider.status("fal-ai/nano-banana-pro/edit", "mock-999999")
