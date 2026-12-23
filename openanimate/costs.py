from __future__ import annotations

from decimal import Decimal
from typing import Any

from openanimate.config import load_models
from openanimate.db import connect
from openanimate.models import CostEstimate, CostItem, ModelSpec, Project, Shot
from openanimate.presets import model_key_for
from openanimate.projects import (
    InvalidProjectInput,
    ProjectError,
    get_project,
    get_shot,
    load_shots,
)
from openanimate.models import JobStatus

SUPPORTED_DURATIONS = (5, 10)
TERMINAL_JOB_STATUSES: tuple[JobStatus, ...] = ("completed", "failed", "cancelled")
ACTIVE_JOB_STATUSES: tuple[JobStatus, ...] = ("queued", "submitted", "in_progress")


class CostError(Exception):
    pass


def _money(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.0001")))


def _spec(models: dict[str, ModelSpec], key: str) -> ModelSpec:
    if key not in models:
        raise CostError(f"Model key {key!r} is missing from models.toml. Add it or restore the default models.toml.")
    return models[key]


def _cost_item(label: str, model_key: str, spec: ModelSpec, quantity: Decimal) -> CostItem:
    total = quantity * Decimal(str(spec.price_usd))
    return CostItem(
        label=label,
        model_key=model_key,
        endpoint=spec.endpoint,
        quantity=float(quantity),
        unit=spec.unit,
        unit_price_usd=spec.price_usd,
        total_usd=_money(total),
    )


def budget_summary(project_id: str) -> tuple[float, float]:
    conn = connect()
    try:
        spent_row = conn.execute(
            "SELECT COALESCE(SUM(amount_usd), 0) AS total FROM spending WHERE project_id = ?",
            (project_id,),
        ).fetchone()
        placeholders = ", ".join("?" for _ in ACTIVE_JOB_STATUSES)
        reserved_row = conn.execute(
            f"SELECT COALESCE(SUM(estimated_cost_usd), 0) AS total FROM jobs WHERE project_id = ? AND status IN ({placeholders})",
            (project_id, *ACTIVE_JOB_STATUSES),
        ).fetchone()
        spent = _money(Decimal(str(spent_row["total"])))
        reserved = _money(Decimal(str(reserved_row["total"])))
        return spent, reserved
    finally:
        conn.close()


def estimate_cost(
    project_id: str,
    shot_id: str | None = None,
    duration_seconds: float = 5.0,
    include_keyframe: bool = True,
    include_animation: bool = True,
    include_voice: bool = False,
    voice_characters: int = 0,
    include_music: bool = False,
    mode: str | None = None,
) -> CostEstimate:
    project: Project = get_project(project_id)
    models = load_models()
    active_mode = mode or project.mode
    if active_mode not in ("draft", "standard", "high"):
        raise CostError(f"Unknown mode {active_mode!r}. Use draft, standard or high.")
    items: list[CostItem] = []

    if shot_id is not None:
        shot = get_shot(project_id, shot_id)
        if shot is None:
            raise ProjectError(
                f"Shot {shot_id!r} was not found in project {project_id!r}. "
                "Call generate_keyframe with that shot_id first, or omit shot_id to price the whole project."
            )
        shots_for_pricing = [shot]
    else:
        shots = load_shots(project_id)
        if shots:
            shots_for_pricing = shots
        else:
            if duration_seconds not in SUPPORTED_DURATIONS:
                raise InvalidProjectInput(
                    f"duration_seconds must be one of {list(SUPPORTED_DURATIONS)}. Kling 2.5 Turbo Pro supports 5 or 10 second clips."
                )
            shots_for_pricing = [
                Shot(id="preview", order=1, prompt="preview", duration_seconds=float(duration_seconds))
            ]

    if include_animation and any(shot.duration_seconds not in SUPPORTED_DURATIONS for shot in shots_for_pricing):
        raise InvalidProjectInput("Each shot duration must be 5 or 10 seconds. Update the shot durations first.")

    if include_keyframe:
        keyframe_key = model_key_for(active_mode, "keyframe")
        keyframe_spec = _spec(models, keyframe_key)
        items.append(
            _cost_item(
                label=f"Keyframes ({len(shots_for_pricing)} images)",
                model_key=keyframe_key,
                spec=keyframe_spec,
                quantity=Decimal(len(shots_for_pricing)),
            )
        )

    if include_animation:
        video_key = model_key_for(active_mode, "video")
        video_spec = _spec(models, video_key)
        total_seconds = sum(Decimal(str(shot.duration_seconds)) for shot in shots_for_pricing)
        items.append(
            _cost_item(
                label=f"Image-to-video ({_money(total_seconds)} seconds)",
                model_key=video_key,
                spec=video_spec,
                quantity=total_seconds,
            )
        )

    if include_voice:
        if voice_characters <= 0:
            raise InvalidProjectInput("voice_characters must be positive when include_voice is true.")
        voice_key = model_key_for(active_mode, "voice")
        voice_spec = _spec(models, voice_key)
        items.append(
            _cost_item(
                label=f"Voice ({voice_characters} characters)",
                model_key=voice_key,
                spec=voice_spec,
                quantity=Decimal(voice_characters) / Decimal(1000),
            )
        )

    if include_music:
        music_key = model_key_for(active_mode, "music")
        music_spec = _spec(models, music_key)
        items.append(
            _cost_item(
                label="Music (1 track)",
                model_key=music_key,
                spec=music_spec,
                quantity=Decimal(1),
            )
        )

    total = sum((Decimal(str(item.total_usd)) for item in items), Decimal("0"))
    spent, reserved = budget_summary(project_id)
    remaining = Decimal(str(project.spending_limit_usd)) - Decimal(str(spent)) - Decimal(str(reserved))
    return CostEstimate(
        project_id=project_id,
        mode=active_mode,
        items=items,
        total_usd=_money(total),
        spent_usd=spent,
        reserved_usd=reserved,
        remaining_usd=_money(remaining),
        spending_limit_usd=project.spending_limit_usd,
        within_budget=total <= remaining + Decimal("0.000001"),
    )
