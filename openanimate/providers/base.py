from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from openanimate.models import JobStatus


class ProviderError(Exception):
    pass


class Provider(ABC):
    name: str

    @abstractmethod
    async def submit(self, endpoint: str, arguments: dict[str, Any]) -> str:
        """Submit a queued generation and return the provider request id."""

    @abstractmethod
    async def status(self, endpoint: str, request_id: str) -> JobStatus:
        """Return the current job status."""

    @abstractmethod
    async def result(self, endpoint: str, request_id: str) -> dict[str, Any]:
        """Return the provider result for a completed request."""

    @abstractmethod
    async def cancel(self, endpoint: str, request_id: str) -> None:
        """Cancel a queued or running request."""
