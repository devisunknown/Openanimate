from __future__ import annotations

from typing import Any

from openanimate.models import JobStatus
from openanimate.providers.base import Provider, ProviderError


class MockProvider(Provider):
    name = "mock"

    def __init__(self) -> None:
        self._requests: dict[str, dict[str, Any]] = {}
        self._counter = 0

    async def submit(self, endpoint: str, arguments: dict[str, Any]) -> str:
        self._counter += 1
        request_id = f"mock-{self._counter:06d}"
        self._requests[request_id] = {
            "endpoint": endpoint,
            "arguments": dict(arguments),
            "status": "completed",
        }
        return request_id

    async def status(self, endpoint: str, request_id: str) -> JobStatus:
        request = self._get(endpoint, request_id)
        return request["status"]

    async def result(self, endpoint: str, request_id: str) -> dict[str, Any]:
        request = self._get(endpoint, request_id)
        if request["status"] != "completed":
            raise ProviderError(
                f"Mock request {request_id} is {request['status']}. Wait for completion or submit a new request."
            )
        return {
            "request_id": request_id,
            "endpoint": request["endpoint"],
            "arguments": request["arguments"],
        }

    async def cancel(self, endpoint: str, request_id: str) -> None:
        request = self._get(endpoint, request_id)
        if request["status"] == "completed":
            raise ProviderError(f"Mock request {request_id} is already completed and cannot be cancelled.")
        request["status"] = "cancelled"

    def _get(self, endpoint: str, request_id: str) -> dict[str, Any]:
        request = self._requests.get(request_id)
        if request is None or request["endpoint"] != endpoint:
            raise ProviderError(f"Mock request {request_id} was not found. Submit a new request first.")
        return request

