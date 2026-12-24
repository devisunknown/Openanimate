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


EditAnimation = Literal["none", "fade", "fade_up", "slide_left", "slide_right", "zoom_in", "ken_burns", "zoom_out"]
EditLayerType = Literal["clip", "image", "text", "audio", "shape"]
EditTextStyle = Literal["plain", "subtitle", "title"]


class Character(BaseModel):
    id: str
    name: str
    description: str
    reference_images: list[str] = Field(default_factory=list)
    transparent_image: str | None = None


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
    transparent_image_path: str
    has_transparency: bool = False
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


class EditCanvas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: int = Field(ge=64, le=4096)
    height: int = Field(ge=64, le=4096)
    fps: int = Field(ge=1, le=60)
    duration_frames: int = Field(ge=1, le=36000)


class EditLayer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: EditLayerType
    start: int = Field(default=0, ge=0)
    duration: int = Field(ge=1, le=36000)
    src: str | None = None
    text: str | None = None
    x: float | None = None
    y: float | None = None
    width: float | None = Field(default=None, gt=0, le=4096)
    height: float | None = Field(default=None, gt=0, le=4096)
    size: int | None = Field(default=None, ge=8, le=400)
    color: str | None = None
    style: EditTextStyle = "plain"
    volume: float = Field(default=1.0, ge=0, le=1)
    fade_in_frames: int = Field(default=0, ge=0, le=36000)
    fade_out_frames: int = Field(default=0, ge=0, le=36000)
    animation: EditAnimation = "none"
    animation_frames: int = Field(default=15, ge=1, le=36000)
    opacity: float = Field(default=1.0, ge=0, le=1)


class EditSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    canvas: EditCanvas
    background: str = "#000000"
    layers: list[EditLayer] = Field(default_factory=list)


class EditResult(BaseModel):
    project_id: str
    saved: bool
    edit: EditSpec


class RenderResult(BaseModel):
    project_id: str
    video_path: str
    duration_seconds: float
    width: int
    height: int
    fps: int
    frame_count: int
    shot_count: int
    layer_count: int
    used_default_edit: bool
    engine: Literal["remotion"] = "remotion"
    cost_usd: float = 0.0
    render_seconds: float


class RenderRecord(BaseModel):
    id: int
    project_id: str
    output_name: str
    output_path: str | None = None
    status: Literal["completed", "failed"]
    width: int | None = None
    height: int | None = None
    fps: int | None = None
    frame_count: int | None = None
    duration_seconds: float | None = None
    cost_usd: float = 0.0
    render_seconds: float = 0.0
    error: str | None = None
    created_at: datetime


class RenderHistory(BaseModel):
    project_id: str
    renders: list[RenderRecord]
