from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AspectRatio = Literal["9:16", "16:9", "1:1", "4:5"]
CameraPreset = Literal["static", "dolly", "orbit", "pan", "crash_zoom"]
StylePreset = Literal["watercolor", "cinematic", "anime", "claymation", "pixel", "3d", "noir", "paper"]
VideoMode = Literal["draft", "standard", "high"]
JobStatus = Literal["queued", "submitted", "in_progress", "completed", "failed", "cancelled"]
ShotStatus = Literal["planned", "keyframe_ready", "animating", "animated", "failed"]


class Project(BaseModel):
    id: str
    title: str
    style: str
    aspect_ratio: AspectRatio
    spending_limit_usd: float = Field(gt=0)
    mode: VideoMode = "standard"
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
    voice: str | None = None
    voice_text: str | None = None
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
    endpoint: str | None = None
    target_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ModelSpec(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: str
    endpoint: str
    price_usd: float = Field(ge=0)
    unit: str
    resolution: str | None = None
    image_field: str = "image_url"
    options: dict[str, object] = Field(default_factory=dict)


class CostItem(BaseModel):
    label: str
    model_key: str
    endpoint: str
    quantity: float
    unit: str
    unit_price_usd: float
    total_usd: float


class CostEstimate(BaseModel):
    project_id: str
    mode: VideoMode = "standard"
    items: list[CostItem]
    total_usd: float
    spent_usd: float
    reserved_usd: float
    remaining_usd: float
    spending_limit_usd: float
    within_budget: bool


class KeyframeResult(BaseModel):
    project_id: str
    shot: Shot
    job: Job
    image_path: str
    deduplicated: bool
    cost_usd: float


class AnimateResult(BaseModel):
    project_id: str
    job: Job
    deduplicated: bool
    cost_usd: float
    next_step: str


class CharacterResult(BaseModel):
    project_id: str
    character: Character
    job: Job
    image_paths: list[str]
    deduplicated: bool
    cost_usd: float


class SvgCharacterResult(BaseModel):
    project_id: str
    character: Character
    svg_path: str
    image_path: str
    cost_usd: float = 0.0


class StoryboardShotInput(BaseModel):
    id: str
    order: int = Field(ge=1)
    prompt: str
    duration_seconds: int = 5
    camera_preset: CameraPreset = "static"
    character_ids: list[str] = Field(default_factory=list)


class StoryboardResult(BaseModel):
    project_id: str
    shots: list[Shot]
    total_duration_seconds: float
    estimated_cost_usd: float


class MusicTrack(BaseModel):
    path: str
    prompt: str | None = None


class VoiceResult(BaseModel):
    project_id: str
    shot: Shot
    job: Job
    audio_path: str
    deduplicated: bool
    cost_usd: float


class MusicResult(BaseModel):
    project_id: str
    job: Job
    music: MusicTrack
    audio_path: str
    deduplicated: bool
    cost_usd: float


class ComposeResult(BaseModel):
    project_id: str
    video_path: str
    srt_path: str
    duration_seconds: float
    width: int
    height: int
    shot_count: int
    voice_tracks: int
    music_used: bool
    subtitle_cues: int
