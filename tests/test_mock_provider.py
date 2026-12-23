from __future__ import annotations

from pathlib import Path

import pytest

from openanimate.providers.base import ProviderError
from openanimate.providers.mock import MockProvider

IMAGE_ENDPOINT = "fal-ai/nano-banana-pro"
VIDEO_ENDPOINT = "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"


async def test_mock_provider_image_lifecycle(tmp_path: Path) -> None:
    provider = MockProvider()
    request_id = await provider.submit(IMAGE_ENDPOINT, {"prompt": "a fox"})
    assert request_id.startswith("mock-")
    assert await provider.status(IMAGE_ENDPOINT, request_id) == "completed"

    result = await provider.result(IMAGE_ENDPOINT, request_id)
    assert result["images"][0]["url"].endswith(".png")

    destination = tmp_path / "keyframe.png"
    await provider.download(result["images"][0]["url"], destination)
    assert destination.read_bytes().startswith(b"\x89PNG")

    with pytest.raises(ProviderError, match="cannot be cancelled"):
        await provider.cancel(IMAGE_ENDPOINT, request_id)


async def test_mock_provider_video_and_pending_polls(tmp_path: Path) -> None:
    provider = MockProvider(polls_until_complete=2)
    request_id = await provider.submit(VIDEO_ENDPOINT, {"prompt": "a fox running"})
    assert await provider.status(VIDEO_ENDPOINT, request_id) == "in_progress"
    assert await provider.status(VIDEO_ENDPOINT, request_id) == "in_progress"
    assert await provider.status(VIDEO_ENDPOINT, request_id) == "completed"

    result = await provider.result(VIDEO_ENDPOINT, request_id)
    assert result["video"]["url"].endswith(".mp4")
    destination = tmp_path / "clip.mp4"
    await provider.download(result["video"]["url"], destination)
    assert destination.read_bytes() == b"openanimate-mock-video"


async def test_mock_provider_upload_requires_file(tmp_path: Path) -> None:
    provider = MockProvider()
    with pytest.raises(ProviderError, match="does not exist"):
        await provider.upload(tmp_path / "missing.png")

    image = tmp_path / "frame.png"
    image.write_bytes(b"png")
    url = await provider.upload(image)
    assert url.startswith("mock://upload/")
    assert url.endswith("/frame.png")


async def test_mock_provider_cancel_and_failure() -> None:
    provider = MockProvider(polls_until_complete=100)
    request_id = await provider.submit(VIDEO_ENDPOINT, {"prompt": "x"})
    await provider.cancel(VIDEO_ENDPOINT, request_id)
    assert await provider.status(VIDEO_ENDPOINT, request_id) == "cancelled"

    other = await provider.submit(VIDEO_ENDPOINT, {"prompt": "y"})
    provider.fail(other, "content policy")
    assert await provider.status(VIDEO_ENDPOINT, other) == "failed"
    with pytest.raises(ProviderError, match="content policy"):
        await provider.result(VIDEO_ENDPOINT, other)


async def test_mock_provider_unknown_request() -> None:
    provider = MockProvider()
    with pytest.raises(ProviderError, match="Submit a new request"):
        await provider.status(IMAGE_ENDPOINT, "mock-999999")
