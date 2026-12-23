from __future__ import annotations

import pytest

from openanimate import costs, projects
from openanimate.models import Shot


def _add_shot(project_id: str, shot_id: str, order: int, duration: float) -> None:
    projects.upsert_shot(
        project_id,
        Shot(id=shot_id, order=order, prompt="A fox in a garden", duration_seconds=duration),
    )


def test_estimate_single_shot_without_storyboard() -> None:
    project = projects.create_project(title="Pricing", style="ink", spending_limit_usd=10)
    estimate = costs.estimate_cost(project.id, duration_seconds=5.0)
    by_key = {item.model_key: item for item in estimate.items}
    assert set(by_key) == {"image.keyframe", "video.i2v"}
    assert by_key["image.keyframe"].total_usd == 0.15
    assert by_key["video.i2v"].total_usd == 0.35
    assert estimate.total_usd == 0.5
    assert estimate.spent_usd == 0.0
    assert estimate.reserved_usd == 0.0
    assert estimate.within_budget is True


def test_estimate_project_with_saved_shots() -> None:
    project = projects.create_project(title="Pricing", style="ink", spending_limit_usd=10)
    _add_shot(project.id, "shot-01", 1, 5)
    _add_shot(project.id, "shot-02", 2, 10)

    estimate = costs.estimate_cost(project.id)
    by_key = {item.model_key: item for item in estimate.items}
    assert by_key["image.keyframe"].quantity == 2
    assert by_key["image.keyframe"].total_usd == 0.3
    assert by_key["video.i2v"].quantity == 15.0
    assert by_key["video.i2v"].total_usd == 1.05
    assert estimate.total_usd == 1.35

    single = costs.estimate_cost(project.id, shot_id="shot-02")
    assert single.total_usd == 0.85


def test_estimate_voice_and_music() -> None:
    project = projects.create_project(title="Audio", style="ink", spending_limit_usd=10)
    estimate = costs.estimate_cost(
        project.id,
        duration_seconds=5,
        include_voice=True,
        voice_characters=1500,
        include_music=True,
    )
    by_key = {item.model_key: item for item in estimate.items}
    assert by_key["audio.voice"].total_usd == 0.15
    assert by_key["audio.music"].total_usd == 0.03
    assert estimate.total_usd == 0.68


def test_estimate_flags_over_budget() -> None:
    project = projects.create_project(title="Tiny", style="ink", spending_limit_usd=0.2)
    estimate = costs.estimate_cost(project.id, duration_seconds=5)
    assert estimate.total_usd == 0.5
    assert estimate.remaining_usd == 0.2
    assert estimate.within_budget is False


def test_estimate_rejects_unsupported_duration_and_missing_shot() -> None:
    project = projects.create_project(title="Check", style="ink")
    with pytest.raises(projects.InvalidProjectInput, match="5 or 10"):
        costs.estimate_cost(project.id, duration_seconds=7)
    with pytest.raises(projects.ProjectError, match="generate_keyframe"):
        costs.estimate_cost(project.id, shot_id="missing-shot")
    with pytest.raises(projects.InvalidProjectInput, match="voice_characters"):
        costs.estimate_cost(project.id, include_voice=True, voice_characters=0)
