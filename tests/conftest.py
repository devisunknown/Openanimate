from __future__ import annotations

from pathlib import Path

import pytest
from fastmcp import Client

from server import mcp


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "OpenAnimate"
    monkeypatch.setenv("OPENANIMATE_HOME", str(home))
    monkeypatch.delenv("FAL_KEY", raising=False)
    return home


@pytest.fixture
async def mcp_client():
    async with Client(mcp) as client:
        yield client
