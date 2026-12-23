from __future__ import annotations

from pathlib import Path

import pytest

from openanimate import config


def test_default_models_load_from_models_toml() -> None:
    models = config.load_models()
    assert models["image.keyframe"].endpoint == "fal-ai/nano-banana-pro/edit"
    assert models["image.keyframe_text"].endpoint == "fal-ai/nano-banana-pro"
    assert models["image.character"].endpoint == "fal-ai/nano-banana-pro"
    assert models["video.i2v"].endpoint == "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"
    assert models["audio.voice"].endpoint == "fal-ai/minimax/speech-2.8-hd"
    assert models["audio.music"].endpoint == "fal-ai/minimax-music/v2"
    assert models["image.keyframe"].price_usd == 0.15
    assert models["video.i2v"].price_usd == 0.07


def test_home_uses_env_override(isolated_home: Path) -> None:
    assert config.get_home() == isolated_home
    assert config.get_db_path() == isolated_home / "openanimate.db"


def test_fal_key_missing_raises_clear_error() -> None:
    with pytest.raises(RuntimeError, match="FAL_KEY is not set"):
        config.get_fal_key()


def test_fal_key_is_read_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAL_KEY", "test-key-value")
    assert config.get_fal_key() == "test-key-value"
