"""Generation providers for OpenAnimate."""

from __future__ import annotations

import os

from openanimate.providers.base import Provider, ProviderError
from openanimate.providers.mock import MockProvider

_provider: Provider | None = None


def get_provider() -> Provider:
    global _provider
    if _provider is not None:
        return _provider
    choice = os.environ.get("OPENANIMATE_PROVIDER", "fal").strip().lower() or "fal"
    if choice == "mock":
        _provider = MockProvider()
        return _provider
    if choice == "fal":
        if not os.environ.get("FAL_KEY", "").strip():
            raise ProviderError(
                "FAL_KEY is not set. Export FAL_KEY in the environment that starts the server. "
                "For a free dry run with no paid calls, set OPENANIMATE_PROVIDER=mock."
            )
        from openanimate.providers.fal import FalProvider

        _provider = FalProvider()
        return _provider
    raise ProviderError(
        f"Unknown OPENANIMATE_PROVIDER {choice!r}. Use 'fal' (default) or 'mock'."
    )


def set_provider(provider: Provider | None) -> None:
    global _provider
    _provider = provider


def reset_provider() -> None:
    set_provider(None)


__all__ = ["Provider", "ProviderError", "MockProvider", "get_provider", "set_provider", "reset_provider"]
