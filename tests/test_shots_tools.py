from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError

from openanimate import db, jobs, projects, providers


async def _new_project(client, limit: float = 10.0) -> str:
    result = await client.call_tool(
        "create_project",
        {"title": "Short Test", "style": "watercolor storybook", "spending_limit_usd": limit},
    )
    return result.structured_content["id"]


def _job_count() -> int:
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) AS total FROM jobs").fetchone()["total"]
    finally:
        conn.close()


async def test_full_keyframe_animate_and_job_flow(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    keyframe = await mcp_client.call_tool(
        "generate_keyframe",
        {
            "project_id": project_id,
            "shot_id": "shot-01",
            "prompt": "A fox walks in a moonlit garden",
            "duration_seconds": 5,
        },
    )
    keyframe_data = keyframe.structured_content
    assert keyframe_data["deduplicated"] is False
    assert keyframe_data["cost_usd"] == 0.15
    assert keyframe_data["job"]["status"] == "completed"
    assert keyframe_data["shot"]["first_frame"] == "shots/shot-01_keyframe.png"
    assert keyframe_data["shot"]["status"] == "keyframe_ready"
    image_path = Path(keyframe_data["image_path"])
    assert image_path.is_file()
    assert image_path.read_bytes().startswith(b"\x89PNG")
    assert any(getattr(block, "type", None) == "image" for block in keyframe.content)
    assert any("animate_shot" in getattr(block, "text", "") for block in keyframe.content)

    repeated = await mcp_client.call_tool(
        "generate_keyframe",
        {
            "project_id": project_id,
            "shot_id": "shot-01",
            "prompt": "A fox walks in a moonlit garden",
            "duration_seconds": 5,
        },
    )
    repeated_data = repeated.structured_content
    assert repeated_data["deduplicated"] is True
    assert repeated_data["cost_usd"] == 0.0
    assert repeated_data["job"]["id"] == keyframe_data["job"]["id"]
    assert len(providers.get_provider().requests) == 1

    animation = await mcp_client.call_tool("animate_shot", {"project_id": project_id, "shot_id": "shot-01"})
    animation_data = animation.structured_content
    assert animation_data["deduplicated"] is False
    assert animation_data["cost_usd"] == 0.35
    assert animation_data["job"]["status"] == "submitted"
    assert animation_data["job"]["provider_request_id"] is not None
    job_id = animation_data["job"]["id"]
    assert "get_job" in animation_data["next_step"]
    assert jobs.budget_state(project_id) == (0.15, 0.35)

    duplicate_animation = await mcp_client.call_tool(
        "animate_shot", {"project_id": project_id, "shot_id": "shot-01"}
    )
    duplicate_data = duplicate_animation.structured_content
    assert duplicate_data["deduplicated"] is True
    assert duplicate_data["cost_usd"] == 0.0
    assert duplicate_data["job"]["id"] == job_id
    assert len(providers.get_provider().requests) == 2

    finished = await mcp_client.call_tool("get_job", {"job_id": job_id})
    finished_data = finished.structured_content
    assert finished_data["status"] == "completed"
    clip_path = Path(finished_data["output_path"])
    assert clip_path.is_file()
    assert clip_path.read_bytes() == b"openanimate-mock-video"
    shot = projects.get_shot(project_id, "shot-01")
    assert shot is not None
    assert shot.clip == "shots/shot-01_clip.mp4"
    assert shot.status == "animated"
    assert jobs.budget_state(project_id) == (0.5, 0.0)

    estimate = (await mcp_client.call_tool("estimate_cost", {"project_id": project_id})).structured_content
    assert estimate["total_usd"] == 0.5
    assert estimate["spent_usd"] == 0.5
    assert estimate["reserved_usd"] == 0.0
    assert estimate["remaining_usd"] == 9.5
    assert estimate["within_budget"] is True


async def test_budget_refusal_through_generate_keyframe(mcp_client) -> None:
    project_id = await _new_project(mcp_client, limit=0.1)
    with pytest.raises(ToolError, match="Budget refused") as error:
        await mcp_client.call_tool(
            "generate_keyframe",
            {"project_id": project_id, "shot_id": "shot-01", "prompt": "A fox"},
        )
    assert "Nothing was submitted" in str(error.value)
    assert _job_count() == 0
    assert projects.get_shot(project_id, "shot-01") is None
    assert len(providers.get_provider().requests) == 0


async def test_budget_refusal_through_animate_shot(mcp_client) -> None:
    project_id = await _new_project(mcp_client, limit=0.25)
    await mcp_client.call_tool(
        "generate_keyframe",
        {"project_id": project_id, "shot_id": "shot-01", "prompt": "A fox"},
    )
    with pytest.raises(ToolError, match="Budget refused") as error:
        await mcp_client.call_tool("animate_shot", {"project_id": project_id, "shot_id": "shot-01"})
    message = str(error.value)
    assert "$0.10 left" in message
    assert "Nothing was submitted" in message
    assert _job_count() == 1
    assert len(providers.get_provider().requests) == 1
    assert jobs.budget_state(project_id) == (0.15, 0.0)


async def test_regenerate_submits_new_paid_job(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    first = await mcp_client.call_tool(
        "generate_keyframe",
        {"project_id": project_id, "shot_id": "shot-01", "prompt": "A fox"},
    )
    second = await mcp_client.call_tool(
        "generate_keyframe",
        {"project_id": project_id, "shot_id": "shot-01", "prompt": "A fox", "regenerate": True},
    )
    assert first.structured_content["job"]["id"] != second.structured_content["job"]["id"]
    assert second.structured_content["deduplicated"] is False
    assert second.structured_content["cost_usd"] == 0.15
    assert jobs.budget_state(project_id) == (0.3, 0.0)


async def test_cancel_job_through_tool(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    await mcp_client.call_tool(
        "generate_keyframe",
        {"project_id": project_id, "shot_id": "shot-01", "prompt": "A fox"},
    )
    animation = await mcp_client.call_tool("animate_shot", {"project_id": project_id, "shot_id": "shot-01"})
    job_id = animation.structured_content["job"]["id"]

    cancelled = await mcp_client.call_tool("cancel_job", {"job_id": job_id})
    assert cancelled.structured_content["status"] == "cancelled"
    assert jobs.budget_state(project_id) == (0.15, 0.0)

    tracked = await mcp_client.call_tool("get_job", {"job_id": job_id})
    assert tracked.structured_content["status"] == "cancelled"


async def test_keyframe_uses_character_reference_images(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    character_dir = projects.project_dir(project_id) / "characters"
    (character_dir / "hero_ref.png").write_bytes(b"fake reference image bytes")
    (character_dir / "hero.json").write_text(
        json.dumps(
            {
                "id": "hero",
                "name": "Hero",
                "description": "A red fox with a green scarf",
                "reference_images": ["characters/hero_ref.png"],
            }
        ),
        encoding="utf-8",
    )
    keyframe = await mcp_client.call_tool(
        "generate_keyframe",
        {
            "project_id": project_id,
            "shot_id": "shot-01",
            "prompt": "Hero waves at the moon",
            "character_ids": ["hero"],
        },
    )
    assert keyframe.structured_content["shot"]["character_ids"] == ["hero"]
    requests = list(providers.get_provider().requests.values())
    assert len(requests) == 1
    assert requests[0]["endpoint"] == "fal-ai/nano-banana-pro/edit"
    assert requests[0]["arguments"]["image_urls"][0].endswith("/hero_ref.png")
    assert "Visual style: watercolor storybook." in requests[0]["arguments"]["prompt"]
    assert requests[0]["arguments"]["aspect_ratio"] == "9:16"
    assert requests[0]["arguments"]["resolution"] == "1K"

    with pytest.raises(ToolError, match="create_character"):
        await mcp_client.call_tool(
            "generate_keyframe",
            {
                "project_id": project_id,
                "shot_id": "shot-02",
                "prompt": "A new shot",
                "character_ids": ["nobody"],
            },
        )


async def test_actionable_errors_for_missing_shot_and_job(mcp_client) -> None:
    project_id = await _new_project(mcp_client)
    with pytest.raises(ToolError, match="generate_keyframe") as error:
        await mcp_client.call_tool("animate_shot", {"project_id": project_id, "shot_id": "shot-01"})
    assert "was not found" in str(error.value)

    with pytest.raises(ToolError, match="job_id") as error:
        await mcp_client.call_tool("get_job", {"job_id": "job_missing"})
    assert "was not found" in str(error.value)

    with pytest.raises(ToolError, match="generate_keyframe"):
        await mcp_client.call_tool("estimate_cost", {"project_id": project_id, "shot_id": "shot-01"})

    with pytest.raises(ToolError, match="5 or 10"):
        await mcp_client.call_tool(
            "generate_keyframe",
            {"project_id": project_id, "shot_id": "shot-01", "prompt": "A fox", "duration_seconds": 7},
        )
