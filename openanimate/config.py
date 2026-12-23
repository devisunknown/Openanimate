from __future__ import annotations

import logging
import os
import sys
import tomllib
from pathlib import Path

from openanimate.models import ModelSpec

PACKAGE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODELS_TOML = PACKAGE_ROOT / "models.toml"


def get_home() -> Path:
    raw = os.environ.get("OPENANIMATE_HOME", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / "OpenAnimate"


def get_db_path() -> Path:
    return get_home() / "openanimate.db"


def get_models_path() -> Path:
    raw = os.environ.get("OPENANIMATE_MODELS", "").strip()
    if raw:
        return Path(raw).expanduser()
    return DEFAULT_MODELS_TOML


def get_fal_key() -> str:
    key = os.environ.get("FAL_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "FAL_KEY is not set. Export FAL_KEY in the environment that starts the server. "
            "Do not put it in project files."
        )
    return key


def load_models(path: Path | None = None) -> dict[str, ModelSpec]:
    models_path = path or get_models_path()
    data = tomllib.loads(models_path.read_text(encoding="utf-8"))
    models: dict[str, ModelSpec] = {}
    for section in ("image", "video", "audio"):
        entries = data.get("models", {}).get(section, {})
        for name, table in entries.items():
            models[f"{section}.{name}"] = ModelSpec(**table)
    return models


def configure_logging() -> None:
    level = os.environ.get("OPENANIMATE_LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )
