from __future__ import annotations

import base64
import hashlib
import uuid
from pathlib import Path
from typing import Any

from openanimate.models import JobStatus
from openanimate.providers.base import Provider, ProviderError

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/p9sAAAAASUVORK5CYII="
)
MOCK_VIDEO_BYTES = b"openanimate-mock-video"
MOCK_AUDIO_BYTES = b"ID3openanimate-mock-audio"


class MockProvider(Provider):
    name = "mock"

    def __init__(self, store: dict[str, dict[str, Any]] | None = None, polls_until_complete: int = 0) -> None:
        self._store = store if store is not None else {}
        self.polls_until_complete = polls_until_complete

    async def submit(self, endpoint: str, arguments: dict[str, Any]) -> str:
        request_id = f"mock-{uuid.uuid4().hex[:12]}"
        self._store[request_id] = {
            "endpoint": endpoint,
            "arguments": dict(arguments),
            "status": "submitted",
            "polls_left": self.polls_until_complete,
            "error": None,
        }
        return request_id

    async def status(self, endpoint: str, request_id: str) -> JobStatus:
        entry = self._entry(endpoint, request_id)
        current = entry["status"]
        if current in ("completed", "failed", "cancelled"):
            return current
        if entry["polls_left"] <= 0:
            entry["status"] = "completed"
            return "completed"
        entry["polls_left"] -= 1
        entry["status"] = "in_progress"
        return "in_progress"

    async def result(self, endpoint: str, request_id: str) -> dict[str, Any]:
        entry = self._entry(endpoint, request_id)
        if entry["status"] == "failed":
            raise ProviderError(entry.get("error") or f"Mock request {request_id} failed.")
        if entry["status"] != "completed":
            raise ProviderError(
                f"Mock request {request_id} is {entry['status']}. Wait for completion or submit a new request."
            )
        if self._is_audio(entry["endpoint"]):
            return {"audio": {"url": f"mock://audio/{request_id}.mp3"}}
        if self._is_video(entry["endpoint"]):
            return {"video": {"url": f"mock://video/{request_id}.mp4"}}
        count = 1
        try:
            count = max(1, int(entry["arguments"].get("num_images", 1)))
        except (TypeError, ValueError):
            count = 1
        if count == 1:
            return {"images": [{"url": f"mock://image/{request_id}.png"}]}
        return {"images": [{"url": f"mock://image/{request_id}-{index}.png"} for index in range(1, count + 1)]}

    async def cancel(self, endpoint: str, request_id: str) -> None:
        entry = self._entry(endpoint, request_id)
        if entry["status"] == "completed":
            raise ProviderError(f"Mock request {request_id} is already completed and cannot be cancelled.")
        if entry["status"] == "cancelled":
            return
        entry["status"] = "cancelled"

    async def upload(self, path: Path) -> str:
        file_path = Path(path)
        if not file_path.is_file():
            raise ProviderError(f"Upload file {str(file_path)!r} does not exist. Create the file first.")
        digest = hashlib.sha256(file_path.read_bytes()).hexdigest()[:12]
        return f"mock://upload/{digest}/{file_path.name}"

    async def download(self, url: str, destination: Path) -> Path:
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        if url.endswith(".png"):
            tmp.write_bytes(PNG_1X1)
        elif url.endswith(".mp3"):
            tmp.write_bytes(MOCK_AUDIO_BYTES)
        else:
            tmp.write_bytes(MOCK_VIDEO_BYTES)
        tmp.replace(dest)
        return dest

    def complete(self, request_id: str) -> None:
        if request_id in self._store:
            self._store[request_id]["status"] = "completed"

    def fail(self, request_id: str, error: str = "Mock generation failed.") -> None:
        if request_id in self._store:
            self._store[request_id]["status"] = "failed"
            self._store[request_id]["error"] = error

    @property
    def requests(self) -> dict[str, dict[str, Any]]:
        return self._store

    def _entry(self, endpoint: str, request_id: str) -> dict[str, Any]:
        entry = self._store.get(request_id)
        if entry is None or entry["endpoint"] != endpoint:
            raise ProviderError(f"Mock request {request_id} was not found. Submit a new request first.")
        return entry

    @staticmethod
    def _is_video(endpoint: str) -> bool:
        return "image-to-video" in endpoint or endpoint.endswith("/video")

    @staticmethod
    def _is_audio(endpoint: str) -> bool:
        return any(part in endpoint for part in ("speech", "music", "tts"))
