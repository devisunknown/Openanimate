from __future__ import annotations

import asyncio
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Awaitable, Callable, TypeVar

import httpx

from openanimate.models import JobStatus

logger = logging.getLogger(__name__)

RETRY_ATTEMPTS = 4
RETRY_BASE_DELAY = 0.5
TRANSIENT_STATUS_CODES = (408, 425, 429, 500, 502, 503, 504)

T = TypeVar("T")


class ProviderError(Exception):
    pass


def is_transient_error(exc: BaseException) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError, TimeoutError, ConnectionError)):
        return True
    code = getattr(exc, "status_code", None)
    return isinstance(code, int) and code in TRANSIENT_STATUS_CODES


async def with_retry(action: Callable[[], Awaitable[T]], *, attempts: int | None = None) -> T:
    total = attempts or RETRY_ATTEMPTS
    last_error: BaseException | None = None
    for attempt in range(1, total + 1):
        try:
            return await action()
        except Exception as exc:
            last_error = exc
            if attempt == total or not is_transient_error(exc):
                raise
            delay = RETRY_BASE_DELAY * (2 ** (attempt - 1))
            logger.warning(
                "Temporary provider error (%s). Retry %s of %s in %.1f seconds.",
                exc,
                attempt + 1,
                total,
                delay,
            )
            await asyncio.sleep(delay)
    if last_error is not None:
        raise last_error
    raise ProviderError("Retry action failed without an error. Try again.")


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

    @abstractmethod
    async def upload(self, path: Path) -> str:
        """Upload one local file and return a URL the model can read."""

    @abstractmethod
    async def download(self, url: str, destination: Path) -> Path:
        """Download a result file into the project folder."""
