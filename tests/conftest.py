from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp import Client

from openanimate import providers
from openanimate.providers import base as provider_base
from server import mcp


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "OpenAnimate"
    monkeypatch.setenv("OPENANIMATE_HOME", str(home))
    monkeypatch.setenv("OPENANIMATE_PROVIDER", "mock")
    monkeypatch.setenv("OPENANIMATE_POLL_INTERVAL", "0")
    monkeypatch.setenv("OPENANIMATE_KEYFRAME_TIMEOUT", "5")
    monkeypatch.delenv("FAL_KEY", raising=False)
    monkeypatch.setattr(provider_base, "RETRY_BASE_DELAY", 0.0)
    providers.reset_provider()
    yield home
    providers.reset_provider()


@pytest.fixture
async def mcp_client():
    async with Client(mcp) as client:
        yield client
