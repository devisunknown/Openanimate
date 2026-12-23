from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import fal_client
import httpx

from openanimate.config import get_fal_key
from openanimate.models import JobStatus
from openanimate.providers.base import Provider, ProviderError, is_transient_error

logger = logging.getLogger(__name__)


class FalProvider(Provider):
    name = "fal"

    def __init__(self, client: fal_client.AsyncClient | None = None) -> None:
        self._client = client

    def _get_client(self) -> fal_client.AsyncClient:
        if self._client is None:
            self._client = fal_client.AsyncClient(key=get_fal_key())
        return self._client

    async def submit(self, endpoint: str, arguments: dict[str, Any]) -> str:
        try:
            handle = await self._get_client().submit(endpoint, arguments)
        except fal_client.FalClientError as exc:
            self._raise_provider_error(f"submit to {endpoint}", exc)
            raise
        return handle.request_id

    async def status(self, endpoint: str, request_id: str) -> JobStatus:
        try:
            status = await self._get_client().status(endpoint, request_id)
        except fal_client.FalClientError as exc:
            self._raise_provider_error(f"status check for request {request_id}", exc)
            raise
        if isinstance(status, fal_client.Queued):
            return "submitted"
        if isinstance(status, fal_client.InProgress):
            return "in_progress"
        if isinstance(status, fal_client.Completed):
            if getattr(status, "error", None):
                return "failed"
            return "completed"
        raise ProviderError(
            f"fal returned an unknown status {type(status).__name__} for request {request_id}. Call get_job again later."
        )

    async def result(self, endpoint: str, request_id: str) -> dict[str, Any]:
        try:
            data = await self._get_client().result(endpoint, request_id)
        except fal_client.FalClientError as exc:
            self._raise_provider_error(f"result for request {request_id}", exc)
            raise
        if not isinstance(data, dict):
            raise ProviderError(f"fal returned an unexpected result for request {request_id}. Try regenerate=True.")
        return data

    async def cancel(self, endpoint: str, request_id: str) -> None:
        try:
            await self._get_client().cancel(endpoint, request_id)
        except fal_client.FalClientError as exc:
            self._raise_provider_error(f"cancel for request {request_id}", exc)
            raise

    async def upload(self, path: Path) -> str:
        file_path = Path(path)
        if not file_path.is_file():
            raise ProviderError(f"Upload file {str(file_path)!r} does not exist. Create the file first.")
        try:
            return await self._get_client().upload_file(file_path)
        except fal_client.FalClientError as exc:
            self._raise_provider_error(f"upload of {file_path.name}", exc)
            raise

    async def download(self, url: str, destination: Path) -> Path:
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        try:
            async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
                async with client.stream("GET", url) as response:
                    response.raise_for_status()
                    with tmp.open("wb") as handle:
                        async for chunk in response.aiter_bytes():
                            if chunk:
                                handle.write(chunk)
            os.replace(tmp, dest)
        finally:
            if tmp.exists():
                tmp.unlink()
        return dest

    @staticmethod
    def _raise_provider_error(action: str, exc: fal_client.FalClientError) -> None:
        if is_transient_error(exc):
            raise exc
        message = str(exc)
        if isinstance(exc, fal_client.FalClientHTTPError) and exc.status_code in (401, 403):
            message = f"{message}. Check that FAL_KEY is valid and has access to this model."
        raise ProviderError(f"fal {action} failed: {message}") from exc
