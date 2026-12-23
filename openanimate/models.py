from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AspectRatio = Literal["9:16", "16:9", "1:1", "4:5"]
CameraPreset = Literal["static", "dolly", "orbit", "pan", "crash_zoom"]
JobStatus = Literal["queued", "submitted", "in_progress", "completed", "failed", "cancelled"]
ShotStatus = Literal["planned", "keyframe_ready", "animating", "animated", "failed"]


class Project(BaseModel):
    id: str
    title: str
    style: str
    aspect_ratio: AspectRatio
    spending_limit_usd: float = Field(gt=0)
    created_at: datetime


class ProjectList(BaseModel):
    projects: list[Project]


class Character(BaseModel):
    id: str
    name: str
    description: str
    reference_images: list[str] = Field(default_factory=list)


class Shot(BaseModel):
    id: str
    order: int = Field(ge=1)
    prompt: str
    camera_preset: CameraPreset = "static"
    character_ids: list[str] = Field(default_factory=list)
    first_frame: str | None = None
    clip: str | None = None
    duration_seconds: float = Field(gt=0)
    status: ShotStatus = "planned"


class Job(BaseModel):
    id: str
    project_id: str
    type: str
    provider_request_id: str | None = None
    input_hash: str
    status: JobStatus = "queued"
    estimated_cost_usd: float = 0.0
    output_path: str | None = None
    error: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: str
    endpoint: str
    price_usd: float = Field(ge=0)
    unit: str
